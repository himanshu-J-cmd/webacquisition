import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { Construct } from 'constructs';
import { CRAWL4AI_PORT } from '../../config/constants';
import { EcsServiceConstruct } from '../l2/ecs-service';

export interface Crawl4AIProps {
  cluster: ecs.Cluster;
  serviceConnectNamespace: string;
  serviceName: string;
  vpcSubnets?: ec2.SubnetSelection;
  desiredCount?: number;
}

export class Crawl4AI extends Construct {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: Crawl4AIProps) {
    super(scope, id);

    // Browser pool: ~270MB permanent + ~180MB per active browser
    // 1 vCPU / 2GB = ~2-3 concurrent browsers (dev)
    // 2 vCPU / 4GB = ~5-6 concurrent browsers (prod)
    const image = ecs.ContainerImage.fromRegistry('unclecode/crawl4ai:0.8.0');

    this.serviceConstruct = new EcsServiceConstruct(this, 'Crawl4AI', {
      cluster: props.cluster,
      serviceName: props.serviceName,
      image,
      containerPort: CRAWL4AI_PORT,
      appProtocol: ecs.AppProtocol.http,
      cpu: 1024,
      memoryLimitMiB: 2048,
      desiredCount: props.desiredCount,
      environment: {
        CRAWL4AI_CACHE_TYPE: 'sqlite',
        MAX_CONCURRENT_TASKS: '5',
        CRAWL4AI_HOOKS_ENABLED: 'false',
        OPENAI_API_KEY: process.env.OPENAI_API_KEY || '',
        ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY || '',
      },
      vpcSubnets: props.vpcSubnets,
      serviceConnect: {
        advertise: true,
      },
    });

    new cdk.CfnOutput(this, 'Crawl4AIServiceUrl', {
      value: `crawl4ai.${props.serviceConnectNamespace}:${CRAWL4AI_PORT}`,
      description: 'Service discovery URL for Crawl4AI',
    });
  }
}
