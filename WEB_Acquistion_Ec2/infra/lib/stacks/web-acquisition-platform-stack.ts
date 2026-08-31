import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as subscriptions from 'aws-cdk-lib/aws-sns-subscriptions';
import { Construct } from 'constructs';
import { PLATFORM_API_PORT } from '../config/constants';
import { BrowserService } from '../constructs/l3/browser-service';
import { PlatformData } from '../constructs/l3/data';
import { DomainRateLimitOptions, EgressProxy } from '../constructs/l3/egress-proxy';
import { ElastiCache } from '../constructs/l3/elasticache';
import { Orchestrator } from '../constructs/l3/orchestrator';
import { PlatformApi } from '../constructs/l3/platform-api';
import { PlatformCluster } from '../constructs/l3/platform-cluster';
import { PlatformLoadBalancer } from '../constructs/l3/platform-load-balancer';

export interface WebAcquisitionPlatformStackProps extends cdk.StackProps {
  environmentName: string;
  retainData?: boolean;
  apiKeysSecretName: string;
  allowedDomains: string[];
  domainRateLimits: Record<string, DomainRateLimitOptions>;
  serviceConnectNamespace: string;
  vpcId: string;
  certificateArn: string;
  alertEmails?: string[];
  vpc?: ec2.IVpc;
  privateSubnets?: ec2.SubnetSelection;
}

export class WebAcquisitionPlatformStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: WebAcquisitionPlatformStackProps) {
    super(scope, id, props);

    const stackNameLower = this.stackName.toLowerCase();
    const serviceName = {
      browserService: 'browser-service',
      egressProxy: 'egress-proxy-tcp',
      orchestrator: 'orchestrator',
      platformApi: 'platform-api',
    };
    const vpc =
      props.vpc ??
      ec2.Vpc.fromLookup(this, 'Vpc', {
        vpcId: props.vpcId,
      });
    const privateSubnets =
      props.privateSubnets ??
      ({
        subnetFilters: [ec2.SubnetFilter.byCidrMask(23)],
      } satisfies ec2.SubnetSelection);

    const data = new PlatformData(this, 'Data', {
      retainData: props.retainData,
    });
    const generatedSecretRemovalPolicy = props.retainData ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY;
    const apiKeysSecret = secretsmanager.Secret.fromSecretNameV2(this, 'ApiKeysSecret', props.apiKeysSecretName);
    const jwtSecret = new secretsmanager.Secret(this, 'JwtSecret', {
      secretName: `${stackNameLower}-jwt`,
      generateSecretString: {
        secretStringTemplate: JSON.stringify({ JWT_KEY_ID: `${props.environmentName}-hs256-v1` }),
        generateStringKey: 'JWT_SECRET_KEY',
        passwordLength: 64,
        excludePunctuation: true,
      },
      removalPolicy: generatedSecretRemovalPolicy,
    });
    const hmacSecret = new secretsmanager.Secret(this, 'HmacSecret', {
      secretName: `${stackNameLower}-hmac`,
      generateSecretString: {
        secretStringTemplate: JSON.stringify({}),
        generateStringKey: 'HMAC_SECRET',
        passwordLength: 64,
        excludePunctuation: true,
      },
      removalPolicy: generatedSecretRemovalPolicy,
    });
    const adminPasswordSecret = new secretsmanager.Secret(this, 'AdminPasswordSecret', {
      secretName: `${stackNameLower}-admin-password`,
      generateSecretString: {
        secretStringTemplate: JSON.stringify({}),
        generateStringKey: 'ADMIN_PASSWORD',
        passwordLength: 40,
        excludePunctuation: true,
      },
      removalPolicy: generatedSecretRemovalPolicy,
    });
    const operatorPasswordSecret = new secretsmanager.Secret(this, 'OperatorPasswordSecret', {
      secretName: `${stackNameLower}-operator-password`,
      generateSecretString: {
        secretStringTemplate: JSON.stringify({}),
        generateStringKey: 'OPERATOR_PASSWORD',
        passwordLength: 40,
        excludePunctuation: true,
      },
      removalPolicy: generatedSecretRemovalPolicy,
    });

    // Cloudflare-block alerts: orchestrator + egress-proxy publish here on a hard block.
    const alertTopic = new sns.Topic(this, 'CloudflareAlertTopic', {
      topicName: `${stackNameLower}-cloudflare-alerts`,
      displayName: 'Web Acquisition Cloudflare block alerts',
    });
    for (const email of props.alertEmails ?? []) {
      alertTopic.addSubscription(new subscriptions.EmailSubscription(email));
    }

    const elastiCache = new ElastiCache(this, 'ElastiCache', {
      cacheSubnetGroupName: stackNameLower,
      replicationGroupName: stackNameLower,
      vpc,
      vpcSubnets: privateSubnets,
    });

    const platformCluster = new PlatformCluster(this, 'Cluster', {
      clusterName: stackNameLower,
      serviceConnectNamespace: props.serviceConnectNamespace,
      vpc,
    });

    const loadBalancer = new PlatformLoadBalancer(this, 'LoadBalancer', {
      certificateArn: props.certificateArn,
      loadBalancerName: stackNameLower,
      vpc,
      vpcSubnets: privateSubnets,
    });

    const egressProxy = new EgressProxy(this, 'EgressProxy', {
      cluster: platformCluster.cluster,
      allowedDomains: props.allowedDomains,
      domainRateLimits: props.domainRateLimits,
      redisSecurityGroup: elastiCache.securityGroup,
      redisUrl: elastiCache.redisUrl,
      serviceConnectNamespace: props.serviceConnectNamespace,
      serviceName: serviceName.egressProxy,
      vpcSubnets: privateSubnets,
      alertTopic,
    });

    const browserService = new BrowserService(this, 'BrowserService', {
      cluster: platformCluster.cluster,
      egressProxySecurityGroup: egressProxy.serviceConstruct.securityGroup,
      egressProxyServiceHost: serviceName.egressProxy,
      serviceConnectNamespace: props.serviceConnectNamespace,
      serviceName: serviceName.browserService,
      vpcSubnets: privateSubnets,
    });

    const orchestrator = new Orchestrator(this, 'Orchestrator', {
      cluster: platformCluster.cluster,
      allowedDomains: props.allowedDomains,
      l1Bucket: data.l1Bucket,
      l2Bucket: data.l2Bucket,
      locksTable: data.locksTable,
      jobsTable: data.jobsTable,
      tokenUsageTable: data.tokenUsageTable,
      apiKeysSecret,
      jwtSecret,
      hmacSecret,
      adminPasswordSecret,
      operatorPasswordSecret,
      browserServiceSecurityGroup: browserService.serviceConstruct.securityGroup,
      egressProxySecurityGroup: egressProxy.serviceConstruct.securityGroup,
      browserServiceHost: serviceName.browserService,
      egressProxyHost: serviceName.egressProxy,
      redisSecurityGroup: elastiCache.securityGroup,
      redisUrl: elastiCache.redisUrl,
      serviceConnectNamespace: props.serviceConnectNamespace,
      serviceName: serviceName.orchestrator,
      vpcSubnets: privateSubnets,
      alertTopic,
    });

    const platformApi = new PlatformApi(this, 'PlatformApi', {
      cluster: platformCluster.cluster,
      apiKeysSecret: apiKeysSecret,
      orchestratorSecurityGroup: orchestrator.serviceConstruct.securityGroup,
      orchestratorServiceHost: serviceName.orchestrator,
      redisSecurityGroup: elastiCache.securityGroup,
      redisUrl: elastiCache.redisUrl,
      serviceConnectNamespace: props.serviceConnectNamespace,
      serviceName: serviceName.platformApi,
      vpcSubnets: privateSubnets,
    });

    // Service Connect clients only learn endpoints that exist before their tasks start.
    browserService.serviceConstruct.service.node.addDependency(egressProxy.serviceConstruct.service);
    orchestrator.serviceConstruct.service.node.addDependency(browserService.serviceConstruct.service);
    orchestrator.serviceConstruct.service.node.addDependency(egressProxy.serviceConstruct.service);
    platformApi.serviceConstruct.service.node.addDependency(orchestrator.serviceConstruct.service);

    loadBalancer.addService('PlatformApiTarget', {
      service: platformApi.serviceConstruct.service,
      containerPort: PLATFORM_API_PORT,
      healthCheckPath: '/health',
    });

    new cdk.CfnOutput(this, 'PlatformApiUrl', {
      value: `https://${loadBalancer.alb.loadBalancerDnsName}`,
      description: 'Platform API internal URL',
    });
  }
}
