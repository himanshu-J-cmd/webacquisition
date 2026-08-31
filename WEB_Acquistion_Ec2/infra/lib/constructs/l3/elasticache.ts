import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as elasticache from 'aws-cdk-lib/aws-elasticache';
import { Construct } from 'constructs';

export interface ElastiCacheProps {
  cacheSubnetGroupName: string;
  replicationGroupName: string;
  vpc: ec2.IVpc;
  vpcSubnets?: ec2.SubnetSelection;
}

export class ElastiCache extends Construct {
  public readonly securityGroup: ec2.SecurityGroup;
  /** Full Redis-compatible URL — a CloudFormation token, safe to pass as ECS env var. */
  public readonly redisUrl: string;
  /** Raw hostname only, exported as a stack output. */
  public readonly redisEndpoint: string;

  constructor(scope: Construct, id: string, props: ElastiCacheProps) {
    super(scope, id);

    this.securityGroup = new ec2.SecurityGroup(this, 'RedisSecurityGroup', {
      vpc: props.vpc,
      description: 'ElastiCache Redis accepts connections from approved service security groups',
      allowAllOutbound: true,
    });

    const selectedSubnets = props.vpc.selectSubnets(props.vpcSubnets ?? { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS });

    const subnetGroup = new elasticache.CfnSubnetGroup(this, 'SubnetGroup', {
      description: 'Scraping platform Redis subnet group',
      subnetIds: selectedSubnets.subnets.map((s) => s.subnetId),
      cacheSubnetGroupName: props.cacheSubnetGroupName,
    });

    const cluster = new elasticache.CfnReplicationGroup(this, 'Resource', {
      replicationGroupId: props.replicationGroupName,
      replicationGroupDescription: 'Scraping Platform Valkey',
      cacheNodeType: 'cache.t4g.micro',
      engine: 'valkey',
      engineVersion: '7.2',
      cacheParameterGroupName: 'default.valkey7',
      numCacheClusters: 1,
      automaticFailoverEnabled: false,
      multiAzEnabled: false,
      cacheSubnetGroupName: subnetGroup.ref,
      securityGroupIds: [this.securityGroup.securityGroupId],
      atRestEncryptionEnabled: true,
      transitEncryptionEnabled: true,
    });

    cluster.addDependency(subnetGroup);

    this.redisEndpoint = cluster.attrPrimaryEndPointAddress;
    this.redisUrl = `rediss://${cluster.attrPrimaryEndPointAddress}:${cluster.attrPrimaryEndPointPort}/0`;

    new cdk.CfnOutput(this, 'RedisEndpoint', {
      value: cluster.attrPrimaryEndPointAddress,
      description: 'ElastiCache Valkey primary endpoint hostname',
    });

    new cdk.CfnOutput(this, 'RedisUrl', {
      value: this.redisUrl,
      description: 'Full Redis-compatible URL for service REDIS_URL env var',
    });
  }
}
