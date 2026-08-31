import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { Construct } from 'constructs';

export interface PlatformClusterProps {
  clusterName: string;
  serviceConnectNamespace: string;
  vpc: ec2.IVpc;
}

export class PlatformCluster extends Construct {
  public readonly cluster: ecs.Cluster;

  constructor(scope: Construct, id: string, props: PlatformClusterProps) {
    super(scope, id);

    this.cluster = new ecs.Cluster(this, 'Cluster', {
      vpc: props.vpc,
      clusterName: props.clusterName,
      containerInsightsV2: ecs.ContainerInsights.ENABLED,
    });

    this.cluster.addDefaultCloudMapNamespace({
      name: props.serviceConnectNamespace,
      vpc: props.vpc,
      useForServiceConnect: true,
    });
  }
}
